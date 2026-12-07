"""
File: test_llm_pipeline.py
Description: US11 acceptance tests for the campaign generation pipeline,
    run in replay mode (recorded replies, no network) against the real
    runner code and the test database: generated campaigns are validated
    in the runner and join the pool, rejected ones say why, the refill job
    tops up a low tier, a generated campaign can be assigned to a run,
    live calls are recorded and capped, and fake mode generates nothing.
Author(s): Tyler Black
"""

import io
import json
import logging
import urllib.error
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from src.business.campaign_selector import CampaignSelector
from src.business.campaigns.runner_player import RunnerCheckPlayer
from src.business.campaigns.seed_loader import (
    SeedLoader,
    UntrustedCampaignError,
)
from src.business.difficulty import Difficulty
from src.business.llm import client as llm_client
from src.business.llm import refill
from src.business.llm.budget import BudgetExceededError, BudgetLedger
from src.business.llm.client import (
    GenerationDisabledError,
    LiveLlmClient,
    LlmRefusedError,
    LlmRequest,
    LlmUnavailableError,
    ReplayLlmClient,
    build_llm_client,
)
from src.business.llm.generator import CampaignGenerator
from src.business.llm.prompts import PromptBuilder
from src.business.llm.refill import CampaignFactory, PoolRefillJob
from src.business.llm.schemas import SMOKE_SCHEMA
from src.business.llm.settings import (
    load_generation_settings,
    load_llm_settings,
)
from src.business.llm.topics import TopicPicker
from src.business.runner_client import RunnerClient
from src.business.runner_transport import ComposeRelayRunnerTransport
from src.data.repositories.campaign_repository import CampaignRepository
from src.data.repositories.llm_usage_repository import LlmUsageRepository
from src.data.repositories.run_repository import RunRepository

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "llm"
# Longer than any recorded stage prompt.
RECORDED_PROMPT_WORDS = 1000


def recording(name: str) -> dict:
    """Return a replay recording from tests/fixtures/llm/."""
    return json.loads((FIXTURES / f"{name}.json").read_text())


def write_recording(tmp_path: Path, exchanges: list[dict]) -> Path:
    """Save ``exchanges`` as a replay file and return its path."""
    path = tmp_path / "replay.json"
    path.write_text(json.dumps({"exchanges": exchanges}))
    return path


@pytest.fixture(scope="module")
def sandbox_player() -> Iterator[RunnerCheckPlayer]:
    """Play LLM-written programs in the real runner container (AC6).

    Never the host-mode runner: recorded LLM programs only ever run in
    the sandbox, even in tests (`make test` starts the runner). The
    module's tests share one relay into the container.
    """
    with ComposeRelayRunnerTransport() as transport:
        yield RunnerCheckPlayer(RunnerClient(transport=transport))


def generator_for(
    path: Path,
    player: RunnerCheckPlayer,
    tier: Difficulty = Difficulty.BEGINNER,
) -> CampaignGenerator:
    """Return a generator replaying ``path``, validating in the runner."""
    settings = load_generation_settings()
    # The recordings predate the Stage 1 input rule and the prompt word
    # budget, so relax both for them.
    guidance = settings.tiers[tier]
    settings = replace(
        settings,
        tiers={
            **settings.tiers,
            tier: replace(
                guidance,
                first_stage_styles=(*guidance.first_stage_styles, "none"),
                prompt_words=RECORDED_PROMPT_WORDS,
            ),
        },
    )
    return CampaignGenerator(
        ReplayLlmClient(path),
        PromptBuilder(settings),
        player,
        settings,
    )


def rejected_recording() -> list[dict]:
    """Return the beginner recording with a Stage 2 that can't pass.

    Its broken program is the reference itself, so the check script
    passes it, both on the first build and on the retry.
    """
    exchanges = recording("beginner_accepted")["exchanges"]
    plan, build_1, solver_1, build_2, solver_2 = exchanges
    weak = dict(build_2["reply"])
    weak["broken_program"] = weak["reference_program"]
    retry = {
        "role": "build",
        "purpose": "retry",
        "reply": {**weak, "prompt": plan["reply"]["stages"][1]["prompt"]},
    }
    return [
        plan,
        build_1,
        solver_1,
        {**build_2, "reply": weak},
        solver_2,
        retry,
        solver_2,
    ]


class FixedPool:
    """Reports a tier as full, except the one tier under test."""

    def __init__(self, repo: CampaignRepository, tier: Difficulty) -> None:
        """Count ``tier`` from ``repo``; every other tier is full."""
        self._repo = repo
        self._tier = tier

    def count_in_stock(self, difficulty: str) -> int:
        """Return the real count for the tier under test, else plenty."""
        if difficulty == self._tier.value:
            return self._repo.count_in_stock(difficulty)
        return 99

    def recent_slugs(self, difficulty: str, limit: int) -> list[str]:
        """Return the tier's recent slugs from the database."""
        return self._repo.recent_slugs(difficulty, limit)


@pytest.mark.parametrize("tier", ["beginner", "medium", "hard"])
def test_recorded_campaign_is_validated_in_the_runner(
    tier: str, sandbox_player: RunnerCheckPlayer
) -> None:
    """AC2: a good recorded campaign passes every check, solver included.

    Purpose: prove the whole pipeline (plan, build, solve, validate)
    accepts a campaign whose stages pass every §4.4 check when played by
    the real runner code.
    Expected: accepted, with one log line per accepted stage.
    """
    difficulty = Difficulty(tier)
    generator = generator_for(
        FIXTURES / f"{tier}_accepted.json", sandbox_player, difficulty
    )

    result = generator.generate(difficulty, "Any Topic")

    assert result.accepted, result.rejection
    assert result.campaign["difficulty"] == tier
    assert len(result.campaign["stages"]) == Difficulty(tier).stages
    assert sum("accepted" in line for line in result.log) == len(
        result.campaign["stages"]
    )


def test_stage_that_fails_twice_rejects_the_campaign(
    tmp_path: Path, sandbox_player: RunnerCheckPlayer
) -> None:
    """AC2: a broken program the check passes rejects the campaign.

    Purpose: our validator, not the LLM, decides; one retry is allowed.
    Expected: rejected, naming Stage 2 and the broken program.
    """
    path = write_recording(tmp_path, rejected_recording())
    generator = generator_for(path, sandbox_player)

    result = generator.generate(Difficulty.BEGINNER, "Etch-a-Sketch")

    assert not result.accepted
    assert result.rejection.startswith("Stage 2:")
    assert "broken_program passes the check script" in result.rejection


def test_refill_adds_accepted_and_logs_rejected(
    tmp_path: Path,
    sandbox_player: RunnerCheckPlayer,
    db_session: Session,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """AC1 and AC3: the refill job tops a low tier up from the LLM.

    Purpose: a rejected campaign is logged with its reason, the next one
    is accepted and stored as a validated, generated campaign, and a new
    run on that tier can be assigned it.
    Expected: one generated campaign in the pool, the warning logged,
    and the selector choosing the generated campaign.
    """
    exchanges = rejected_recording()
    exchanges += recording("beginner_accepted")["exchanges"]
    repo = CampaignRepository(db_session)
    settings = replace(load_generation_settings(), fresh_per_tier=1)
    pool = FixedPool(repo, Difficulty.BEGINNER)
    factory = CampaignFactory(
        generator_for(write_recording(tmp_path, exchanges), sandbox_player),
        pool,
        TopicPicker(),
        settings,
    )
    loader = SeedLoader(repo)

    def save(campaign: dict, slug: str) -> None:
        loader.save_validated(campaign, slug, "generated")

    # Alembic's logging setup disables loggers that already exist.
    monkeypatch.setattr(logging.getLogger(refill.__name__), "disabled", False)
    caplog.set_level(logging.WARNING, logger=refill.__name__)
    results = PoolRefillJob(factory, pool, save, settings).run_pass()

    assert [result.accepted for result in results] == [False, True]
    assert "broken_program passes" in caplog.text
    stored = repo.get_by_slug(repo.recent_slugs("beginner", 1)[0])
    assert (stored.source, stored.status) == ("generated", "validated")
    assert stored.slug.startswith("beginner/gen-")
    selector = CampaignSelector(repo, RunRepository(db_session))
    assert selector.choose(424242, Difficulty.BEGINNER).id == stored.id


class FakeResponse:
    """A urlopen response holding one Azure chat completion."""

    def __init__(self, body: dict) -> None:
        """Answer with ``body`` as JSON."""
        self._body = json.dumps(body).encode()

    def __enter__(self) -> "FakeResponse":
        """Return itself, like urlopen's response."""
        return self

    def __exit__(self, *_: object) -> None:
        """Nothing to close."""

    def read(self) -> bytes:
        """Return the JSON body."""
        return self._body


COMPLETION = {
    "choices": [
        {"finish_reason": "stop", "message": {"content": '{"reply": "ok"}'}}
    ],
    "usage": {"prompt_tokens": 1000, "completion_tokens": 150},
}
SMOKE_REQUEST = LlmRequest("smoke", "smoke", "s", "u", "smoke", SMOKE_SCHEMA)


def live_client(
    db_session: Session, total_cap: float, opener: object
) -> tuple[LiveLlmClient, BudgetLedger, LlmUsageRepository]:
    """Return a live client on a mocked Azure, its ledger, and the rows."""
    settings = load_llm_settings()
    usage = LlmUsageRepository(db_session)
    ledger = BudgetLedger(
        usage,
        settings.prices,
        total_cap_usd=total_cap,
        daily_cap_usd=1.0,
        clock=lambda: datetime.now(UTC),
    )
    client = LiveLlmClient(
        "https://example.invalid", "test-key", settings, ledger, opener
    )
    return client, ledger, usage


def test_live_call_is_recorded_and_capped(db_session: Session) -> None:
    """AC4: every live call is priced and recorded; the cap stops calls.

    Purpose: with a mocked Azure, a call reserves its worst case, then
    settles to the real tokens and cost. A call whose worst case would
    cross the cap is refused before anything is sent.
    Expected: one settled ledger row, then BudgetExceededError, no send.
    """
    sent: list[object] = []

    def opener(request: object, timeout: float) -> FakeResponse:
        sent.append(request)
        return FakeResponse(COMPLETION)

    # Room for one worst-case smoke call, not two.
    client, ledger, usage = live_client(db_session, 0.0005, opener)

    reply = client.complete(SMOKE_REQUEST)

    assert reply.data == {"reply": "ok"}
    assert usage.total_spent() == pytest.approx(
        ledger.cost_of(reply.usage), abs=1e-6
    )
    assert usage.summary()[0][:3] == (reply.usage.model, "smoke", 1)
    with pytest.raises(BudgetExceededError):
        client.complete(SMOKE_REQUEST)
    assert len(sent) == 1


def test_refused_call_is_released_and_timeout_is_kept(
    db_session: Session,
) -> None:
    """AC4: a refused call costs nothing; an unanswered one stays charged.

    Purpose: an HTTP error means Azure charged nothing, so the
    reservation is released; a timeout may have been charged, so its
    worst-case reservation stays in the ledger.
    Expected: zero spend after the refusal, the worst case after the
    timeout.
    """

    def refuse(request: object, timeout: float) -> FakeResponse:
        raise urllib.error.HTTPError("u", 429, "busy", {}, io.BytesIO(b""))

    client, ledger, usage = live_client(db_session, 1.0, refuse)
    with pytest.raises(LlmRefusedError):
        client.complete(SMOKE_REQUEST)
    assert usage.total_spent() == 0

    def hang(request: object, timeout: float) -> FakeResponse:
        raise TimeoutError("no answer")

    client, ledger, usage = live_client(db_session, 1.0, hang)
    with pytest.raises(LlmUnavailableError):
        client.complete(SMOKE_REQUEST)
    assert usage.total_spent() > 0


def test_fake_mode_never_generates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """AC5: with no Azure key and LLM_MODE=fake, nothing is generated.

    Purpose: the default mode can't build an LLM client, and the refill
    job exits without doing anything.
    Expected: GenerationDisabledError, and refill_pool returns 0.
    """
    from scripts import refill_pool

    monkeypatch.setenv("LLM_MODE", llm_client.DEFAULT_MODE)
    monkeypatch.delenv("AZURE_OPENAI_API_KEY", raising=False)
    with pytest.raises(GenerationDisabledError):
        build_llm_client(load_llm_settings(), lambda: None)

    assert refill_pool.main(["--once"]) == 0


def test_generated_code_only_runs_in_the_runner() -> None:
    """AC6: the pipeline plays LLM-written code only through the runner.

    Purpose: no module of the generation pipeline imports the host-mode
    player or executes program text itself.
    Expected: none of the forbidden names appear in their sources.
    """
    root = Path(__file__).resolve().parents[2] / "src" / "business"
    sources = [
        root / "llm" / "generator.py",
        root / "llm" / "refill.py",
        root / "campaigns" / "runner_player.py",
    ]
    for source in sources:
        text = source.read_text()
        for forbidden in ("TrustedSeedPlayer", "run_check", "exec(", "eval("):
            assert forbidden not in text, (source.name, forbidden)


def campaign_from_recording(name: str) -> dict:
    """Assemble the campaign a recording describes."""
    exchanges = recording(name)["exchanges"]
    plan = exchanges[0]["reply"]
    builds = [
        item["reply"] for item in exchanges if item["purpose"] == "build"
    ]
    return {
        "title": plan["title"],
        "difficulty": name.split("_")[0],
        "stages": [
            {
                "stage": planned["stage"],
                "prompt": planned["prompt"],
                "input": planned["input"],
                "check_script": build["check_script"],
                "reference_program": build["reference_program"],
                "broken_program": build["broken_program"],
            }
            for planned, build in zip(plan["stages"], builds, strict=True)
        ],
    }


def test_committed_generated_file_loads_through_the_runner(
    tmp_path: Path, db_session: Session, sandbox_player: RunnerCheckPlayer
) -> None:
    """AC6: committed generated files are validated in the runner.

    Purpose: `make seed` loads content/campaigns/generated/ with source
    "generated", playing every program through a runner-backed player,
    and refuses to load one without it.
    Expected: refused without a player; stored as generated and
    validated with one.
    """
    folder = tmp_path / "beginner"
    folder.mkdir()
    campaign = campaign_from_recording("beginner_accepted")
    (folder / "gen-etch-a-sketch-0001.json").write_text(json.dumps(campaign))
    repo = CampaignRepository(db_session)

    loader = SeedLoader(repo)

    with pytest.raises(UntrustedCampaignError):
        loader.load_directory(tmp_path, "generated")
    loaded = loader.load_directory(tmp_path, "generated", sandbox_player)

    assert [item.slug for item in loaded] == [
        "beginner/gen-etch-a-sketch-0001"
    ]
    assert (loaded[0].source, loaded[0].status) == ("generated", "validated")
