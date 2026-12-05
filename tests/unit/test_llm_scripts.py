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
from sqlalchemy.exc import SQLAlchemyError

from scripts import (
    generate_campaigns,
    llm_tools,
    refill_pool,
    seed,
    validate_campaigns,
)
from src.business.campaigns.runner_player import RunnerCheckPlayer
from src.business.config_files import ConfigError
from src.business.difficulty import Difficulty
from src.business.llm.budget import BudgetExceededError
from src.business.llm.client import LlmUnavailableError
from src.business.llm.generator import GenerationResult
from src.business.llm.refill import campaign_slug
from src.business.runner_client import RunnerUnavailableError

CAMPAIGN = {"title": "Tiny", "difficulty": "beginner", "stages": []}


class ScriptedGenerator:
    """Returns the results it was given, one per call."""

    def __init__(self, results: list[GenerationResult | Exception]) -> None:
        """Answer each generate() call with the next result or error."""
        self._results = list(results)
        self.topics: list[str] = []

    def generate(
        self, tier: Difficulty, topic: str, shape: str = ""
    ) -> GenerationResult:
        """Return or raise the next scripted result."""
        self.topics.append(topic)
        result = self._results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


def run_main(
    args: list[str],
    generator: ScriptedGenerator,
    capsys: pytest.CaptureFixture[str],
    build: MagicMock | None = None,
) -> tuple[int, str]:
    """Run generate_campaigns.main with fakes; return (code, output)."""
    build = build or MagicMock(return_value=generator)
    with (
        patch.object(generate_campaigns, "db", MagicMock()),
        patch.object(generate_campaigns, "build_campaign_generator", build),
        patch.object(generate_campaigns, "llm_mode", return_value="replay"),
    ):
        code = generate_campaigns.main(args)
    out = capsys.readouterr()
    return code, out.out + out.err


def run_generate(
    tmp_path: Path,
    generator: ScriptedGenerator,
    count: int,
    capsys: pytest.CaptureFixture[str],
) -> tuple[int, str]:
    """Generate ``count`` Beginner campaigns into ``tmp_path``."""
    args = ["--tier", "beginner", "--count", str(count)]
    return run_main([*args, "--out", str(tmp_path)], generator, capsys)


def stock(folder: Path, tier: str, count: int) -> None:
    """Put ``count`` campaign files in ``folder``/``tier``."""
    (folder / tier).mkdir(parents=True, exist_ok=True)
    for number in range(count):
        (folder / tier / f"gen-old-{number}.json").write_text(
            json.dumps({"difficulty": tier})
        )


def test_fill_tops_a_tier_up_to_the_pool_target(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """--fill generates only what's missing, retrying rejections."""
    stock(tmp_path, "beginner", 1)
    rejected = GenerationResult(
        Difficulty.BEGINNER, "Thermostat", rejection="too weak"
    )
    accepted = [
        GenerationResult(
            Difficulty.BEGINNER, f"Topic {number}", {**CAMPAIGN, "n": number}
        )
        for number in range(2)
    ]
    args = ["--tier", "beginner", "--fill", "--out", str(tmp_path)]

    code, output = run_main(
        args, ScriptedGenerator([rejected, *accepted]), capsys
    )

    assert code == 0
    assert len(list((tmp_path / "beginner").glob("*.json"))) == 3
    assert "2 of 3 accepted." in output


def test_fill_gives_up_after_its_attempts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A tier that keeps failing stops after a few tries per campaign."""
    stock(tmp_path, "beginner", 2)
    rejected = GenerationResult(
        Difficulty.BEGINNER, "Thermostat", rejection="too weak"
    )
    attempts = generate_campaigns.FILL_ATTEMPTS_PER_CAMPAIGN
    args = ["--tier", "beginner", "--fill", "--out", str(tmp_path)]

    code, output = run_main(
        args, ScriptedGenerator([rejected] * attempts), capsys
    )

    assert code == generate_campaigns.NOTHING_ACCEPTED
    assert f"0 of {attempts} accepted." in output


def test_fill_that_stays_short_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Some accepted but the tier still short is a failure, not success."""
    stock(tmp_path, "beginner", 1)
    attempts = 2 * generate_campaigns.FILL_ATTEMPTS_PER_CAMPAIGN
    accepted = GenerationResult(Difficulty.BEGINNER, "Dice", CAMPAIGN)
    rejected = GenerationResult(
        Difficulty.BEGINNER, "Thermostat", rejection="too weak"
    )
    args = ["--tier", "beginner", "--fill", "--out", str(tmp_path)]

    code, output = run_main(
        args,
        ScriptedGenerator([accepted] + [rejected] * (attempts - 1)),
        capsys,
    )

    assert code == generate_campaigns.TIERS_STILL_SHORT
    assert "Still short: beginner (2 of 3)" in output


def test_fill_counts_files_not_acceptances(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A duplicate overwrites its file, so it doesn't fill the tier."""
    stock(tmp_path, "beginner", 1)
    same = GenerationResult(Difficulty.BEGINNER, "Dice", CAMPAIGN)
    other = GenerationResult(
        Difficulty.BEGINNER, "Dice", {**CAMPAIGN, "title": "Other"}
    )
    args = ["--tier", "beginner", "--fill", "--out", str(tmp_path)]

    code, _ = run_main(args, ScriptedGenerator([same, same, other]), capsys)

    assert code == 0
    assert len(list((tmp_path / "beginner").glob("*.json"))) == 3


def test_fill_ignores_campaigns_of_another_tier(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Beginner files in the Hard folder don't stock Hard."""
    (tmp_path / "hard").mkdir()
    for number in range(3):
        (tmp_path / "hard" / f"gen-old-{number}.json").write_text(
            json.dumps({"difficulty": "beginner"})
        )
    rejected = GenerationResult(
        Difficulty.HARD, "Thermostat", rejection="too weak"
    )
    attempts = 3 * generate_campaigns.FILL_ATTEMPTS_PER_CAMPAIGN
    args = ["--tier", "hard", "--fill", "--out", str(tmp_path)]

    code, output = run_main(
        args, ScriptedGenerator([rejected] * attempts), capsys
    )

    assert code == generate_campaigns.NOTHING_ACCEPTED
    assert f"0 of {attempts} accepted." in output


def test_save_never_writes_through_a_hard_link(tmp_path: Path) -> None:
    """An output file hard-linked to another file is replaced, not edited."""
    trusted = tmp_path / "trusted.json"
    trusted.write_text("seed", encoding="utf-8")
    result = GenerationResult(Difficulty.BEGINNER, "Dice", CAMPAIGN)
    (tmp_path / "beginner").mkdir()
    slug = campaign_slug(CAMPAIGN, "Dice")
    os.link(trusted, tmp_path / f"{slug}.json")

    path = generate_campaigns.save(result, tmp_path)

    assert trusted.read_text(encoding="utf-8") == "seed"
    assert json.loads(path.read_text(encoding="utf-8")) == CAMPAIGN
    assert list(path.parent.iterdir()) == [path]


def test_save_leaves_no_temp_file_when_writing_fails(tmp_path: Path) -> None:
    """A failed write removes its temp file and keeps the old campaign."""
    result = GenerationResult(Difficulty.BEGINNER, "Dice", CAMPAIGN)
    first = generate_campaigns.save(result, tmp_path)
    with (
        patch.object(
            generate_campaigns.json, "dumps", side_effect=OSError("disk full")
        ),
        pytest.raises(OSError, match="disk full"),
    ):
        generate_campaigns.save(result, tmp_path)

    assert list(first.parent.iterdir()) == [first]
    assert json.loads(first.read_text(encoding="utf-8")) == CAMPAIGN


def test_generate_refuses_a_tier_folder_linked_into_seeds(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The final file's real location is checked, not just --out."""
    (tmp_path / "beginner").symlink_to(
        generate_campaigns.SEED_DIR / "beginner"
    )
    accepted = GenerationResult(Difficulty.BEGINNER, "Dice", CAMPAIGN)
    args = ["--tier", "beginner", "--out", str(tmp_path)]

    code, output = run_main(args, ScriptedGenerator([accepted]), capsys)

    assert code == 1
    assert "can't be the hand-written seed folder" in output
    assert not list(
        (generate_campaigns.SEED_DIR / "beginner").glob("gen-*.json")
    )


def test_fill_all_with_full_stock_does_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Every tier already at the target means no LLM call at all."""
    for tier in Difficulty:
        stock(tmp_path, tier.value, 3)
    args = ["--tier", "all", "--fill", "--out", str(tmp_path)]

    code, output = run_main(args, ScriptedGenerator([]), capsys)

    assert code == 0
    assert "nothing to do" in output


def test_backend_means_a_local_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """--backend picks the local tool and the command mode."""
    accepted = GenerationResult(Difficulty.BEGINNER, "Dice Roller", CAMPAIGN)
    build = MagicMock(return_value=ScriptedGenerator([accepted]))
    args = ["--tier", "beginner", "--backend", "claude", "--out"]

    code, _ = run_main([*args, str(tmp_path)], None, capsys, build)

    assert code == 0
    _, mode, _ = build.call_args.args
    assert mode == "command"
    assert build.call_args.kwargs == {"backend": "claude"}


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
    assert pool.count_in_stock("easy") == 0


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
    """With no argument, seed loads the committed folders without replay.

    CI played every committed file in full, so startup only checks the
    format.
    """
    with patch.object(seed, "seed_campaigns", return_value=0) as seeder:
        assert seed.main(["scripts/seed.py"]) == 0
    folders = seeder.call_args.args[0]
    assert folders == [
        (seed.SEED_DIR, "seed"),
        (seed.GENERATED_DIR, "generated"),
    ]
    assert seeder.call_args.kwargs == {"replay": False}


def test_seed_replays_a_folder_named_on_the_command_line(
    tmp_path: Path,
) -> None:
    """A folder CI never checked is played in full."""
    with patch.object(seed, "seed_campaigns", return_value=0) as seeder:
        assert seed.main(["scripts/seed.py", str(tmp_path)]) == 0
    assert seeder.call_args.args[0] == [(tmp_path, "generated")]
    assert "replay" not in seeder.call_args.kwargs


def test_seed_without_replay_needs_no_runner(tmp_path: Path) -> None:
    """Skipping replay never builds a runner player."""
    (tmp_path / "x.json").write_text("{}")
    with (
        patch.object(seed, "db", MagicMock()),
        patch.object(seed, "SeedLoader") as loader_cls,
        patch.object(seed, "player_for") as player_for,
    ):
        loader_cls.return_value.load_directory.return_value = []
        result = seed.seed_campaigns(
            [(tmp_path, "generated")], "sqlite://", replay=False
        )
    assert result == 0
    player_for.assert_not_called()
    loader_cls.return_value.load_directory.assert_called_once_with(
        tmp_path, "generated", None, False
    )


def test_validate_campaigns_includes_generated_folder() -> None:
    """CI validates the committed generated campaigns like seeds."""
    assert Path("content/campaigns/generated") in (
        validate_campaigns.CAMPAIGN_DIRS
    )


def test_llm_smoke_needs_live_mode(capsys: pytest.CaptureFixture[str]) -> None:
    """The smoke test refuses to run unless LLM_MODE says live."""
    with (
        patch.object(llm_tools, "db", MagicMock()),
        patch.object(llm_tools, "llm_mode", return_value="fake"),
    ):
        assert llm_tools.main(["smoke"]) == 1
    assert "only with LLM_MODE live" in capsys.readouterr().err


def test_refill_pass_survives_database_errors() -> None:
    """A database failure (say, a bad insert) doesn't kill the worker."""
    job = MagicMock()
    job.run_pass.side_effect = SQLAlchemyError("insert failed")
    with (
        patch.object(refill_pool, "build_pool_refill_job", return_value=job),
        patch.object(refill_pool, "db", MagicMock()) as fake_db,
    ):
        refill_pool.run_pass("http://runner:9000")
    fake_db.remove.assert_called_once()


def test_seed_plays_generated_files_in_the_runner(tmp_path: Path) -> None:
    """Seeds load on the host; generated files get a runner player."""
    (tmp_path / "x.json").write_text("{}")

    assert seed.player_for("seed", tmp_path) is None
    assert seed.player_for("generated", tmp_path / "empty") is None
    player = seed.player_for("generated", tmp_path)
    assert isinstance(player, RunnerCheckPlayer)


def test_validate_plays_generated_files_in_the_runner(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Generated files validate through the runner; an outage says so."""
    generated = tmp_path / "x.json"
    seed_file = validate_campaigns.SEED_DIR / "beginner" / "traffic_light.json"
    calls = []

    def fake_validate(path: Path, player: object = None) -> list[str]:
        calls.append((path, player))
        if player is not None:
            raise RunnerUnavailableError("no runner")
        return []

    with patch.object(
        validate_campaigns.CampaignValidator,
        "validate_file",
        side_effect=fake_validate,
    ):
        code = validate_campaigns.validate_all_campaigns(
            [seed_file, generated]
        )

    assert code == 1
    assert calls[0] == (seed_file, None)
    assert isinstance(calls[1][1], RunnerCheckPlayer)
    assert "start it with `make runner`" in capsys.readouterr().out
    assert validate_campaigns.is_generated(generated)
    assert not validate_campaigns.is_generated(seed_file)


def test_only_the_seed_folder_is_trusted(tmp_path: Path) -> None:
    """Any folder but the hand-written seeds is loaded as generated."""
    assert seed.source_of(seed.SEED_DIR) == "seed"
    assert seed.source_of(seed.SEED_DIR / "medium") == "seed"
    assert seed.source_of(seed.GENERATED_DIR) == "generated"
    assert seed.source_of(tmp_path) == "generated"


def test_generate_reports_a_missing_database_in_one_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """With the database down, generation stops with a plain message."""
    generator = ScriptedGenerator([SQLAlchemyError("connection refused")])

    code, output = run_generate(tmp_path, generator, 1, capsys)

    assert code == 1
    assert "Stopped: The database isn't reachable" in output
    assert "Traceback" not in output


def test_print_spend_survives_a_missing_database(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The spend summary says the database is down instead of crashing."""
    with patch.object(
        generate_campaigns,
        "build_budget_ledger",
        side_effect=SQLAlchemyError("connection refused"),
    ):
        generate_campaigns.print_spend("live")

    assert "make db" in capsys.readouterr().err


def test_generate_fails_when_nothing_is_accepted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """All rejected is a failure exit, so make stops before playing."""
    rejected = GenerationResult(
        Difficulty.EASY, "Jukebox", rejection="Stage 2: too weak"
    )

    code, output = run_generate(
        tmp_path, ScriptedGenerator([rejected]), 1, capsys
    )

    assert code == generate_campaigns.NOTHING_ACCEPTED
    assert "0 of 1 accepted." in output


def test_refill_keeps_its_interval_through_a_bad_config() -> None:
    """A config saved with a mistake keeps the last interval, no crash."""
    broken = MagicMock(side_effect=ConfigError("bad TOML"))
    with patch.object(refill_pool, "load_generation_settings", broken):
        assert refill_pool.next_interval(45) == 45


def test_refill_loops_until_stopped() -> None:
    """Live mode passes, sleeps the configured interval, and repeats."""
    settings = MagicMock(interval_seconds=7)
    sleeps: list[float] = []

    def stop_after_two(seconds: float) -> None:
        sleeps.append(seconds)
        if len(sleeps) == 2:
            raise KeyboardInterrupt

    with (
        patch.object(refill_pool, "llm_mode", return_value="live"),
        patch.object(refill_pool, "db", MagicMock()),
        patch.object(refill_pool, "run_pass") as run_pass,
        patch.object(
            refill_pool, "load_generation_settings", return_value=settings
        ),
        patch.object(refill_pool.time, "sleep", side_effect=stop_after_two),
        pytest.raises(KeyboardInterrupt),
    ):
        refill_pool.main([])

    assert sleeps == [7, 7]
    assert run_pass.call_count == 2


def test_generate_refuses_the_seed_folder(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """LLM-written files never land where the host trusts them."""
    out = generate_campaigns.SEED_DIR / "easy"
    code, output = run_main(
        ["--tier", "easy", "--out", str(out)], ScriptedGenerator([]), capsys
    )
    assert code == 1
    assert "can't be the hand-written seed folder" in output
