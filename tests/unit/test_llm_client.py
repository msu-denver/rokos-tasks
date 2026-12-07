"""
File: test_llm_client.py
Description: Tests LLM client requests, replies, failures, and selection.
Author(s): Tyler Black
"""

import hashlib
import io
import json
import subprocess
import traceback
from dataclasses import replace
from pathlib import Path
from typing import Any
from unittest.mock import Mock, call, sentinel
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request

import pytest

from src.business.config_files import ConfigError
from src.business.llm import azure_identity
from src.business.llm import client as client_module
from src.business.llm.budget import BudgetExceededError, BudgetLedger, Usage
from src.business.llm.client import (
    DEFAULT_MODE,
    LIVE_CONFIRMATION,
    MODES,
    V1_PATH,
    CommandLlmClient,
    GenerationDisabledError,
    LiveLlmClient,
    LiveModeNotConfirmedError,
    LlmRefusedError,
    LlmReply,
    LlmReplyError,
    LlmRequest,
    LlmUnavailableError,
    RecordingLlmClient,
    ReplayExhaustedError,
    ReplayLlmClient,
    _estimated_input_tokens,
    build_llm_client,
    chat_completions_url,
    llm_mode,
    parse_json_reply,
)
from src.business.llm.schemas import SMOKE_SCHEMA
from src.business.llm.settings import (
    CommandRole,
    LlmSettings,
    load_llm_settings,
)

ENDPOINT = "https://example.invalid"
DUMMY_KEY = "unit-test-dummy-key"
REQUEST = LlmRequest(
    "smoke", "smoke", "System text", "User text", "smoke", SMOKE_SCHEMA
)
REPLY = {"reply": "ok"}
PLAN_REQUEST = replace(REQUEST, role="plan", purpose="plan")
LLM_MODE = "LLM_MODE"
LLM_REPLAY_FILE = "LLM_REPLAY_FILE"
CONFIRM_LIVE = "CONFIRM_LIVE"
AZURE_ENDPOINT = "AZURE_OPENAI_ENDPOINT"
AZURE_KEY = "AZURE_OPENAI_API_KEY"
_, REPLAY_MODE, COMMAND_MODE, LIVE_MODE = MODES
ESTIMATED_INPUT_TOKENS = (
    len((REQUEST.system + REQUEST.user + json.dumps(REQUEST.schema)).encode())
    + 100
)


@pytest.fixture
def llm_settings(monkeypatch: pytest.MonkeyPatch) -> LlmSettings:
    """Use the checked-in settings for fake client calls."""
    for name in (
        "ROKOS_CONFIG_DIR",
        "LLM_COMMAND",
        "LLM_BACKEND",
        "LLM_TOTAL_BUDGET_USD",
        "LLM_DAILY_BUDGET_USD",
    ):
        monkeypatch.delenv(name, raising=False)
    return load_llm_settings()


@pytest.fixture
def live_dependencies() -> Mock:
    """Keep a shared call log for the fake opener and budget ledger."""
    ledger = Mock(spec=BudgetLedger)
    ledger.reserve.return_value = sentinel.reservation
    ledger.attach_mock(Mock(), "open")
    return ledger


@pytest.mark.parametrize(
    "raw",
    [
        ' {"reply": "ok"} ',
        '```json\n{"reply": "ok"}\n```',
        'Here it is: {"reply": "ok"}.',
    ],
)
def test_parse_json_object(raw: str) -> None:
    """Accept a JSON object, including fenced output and surrounding prose."""
    assert parse_json_reply(raw) == REPLY


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        ("no JSON here", "held no JSON object"),
        ("}{", "held no JSON object"),
        ('{"reply": }', "wasn't valid JSON"),
        ('[{"reply": "ok"}]', "wasn't a JSON object"),
    ],
)
def test_parse_invalid_json_reply(raw: str, message: str) -> None:
    """Reject missing, malformed, and non-object JSON with distinct errors."""
    with pytest.raises(LlmReplyError, match=message):
        parse_json_reply(raw)


@pytest.mark.parametrize("path", ["", V1_PATH])
def test_chat_completions_url(path: str) -> None:
    """Normalize an HTTPS endpoint and append the v1 path only once."""
    assert chat_completions_url(f" {ENDPOINT}{path}/ ") == (
        f"{ENDPOINT}{V1_PATH}/chat/completions"
    )


def test_insecure_endpoint() -> None:
    """Reject an HTTP endpoint before a live client can send anything."""
    with pytest.raises(
        LiveModeNotConfirmedError, match="must be an https:// URL"
    ):
        chat_completions_url("http://example.invalid")


def _live(settings: LlmSettings, dependencies: Mock) -> LiveLlmClient:
    return LiveLlmClient(
        ENDPOINT, DUMMY_KEY, settings, dependencies, opener=dependencies.open
    )


def _response(data: dict[str, Any]) -> io.BytesIO:
    return io.BytesIO(json.dumps(data).encode())


def test_live_request_and_usage(
    llm_settings: LlmSettings, live_dependencies: Mock
) -> None:
    """Reserve the worst case, send strict JSON, and settle actual usage."""
    live_dependencies.open.return_value = _response(
        {
            "choices": [{"message": {"content": json.dumps(REPLY)}}],
            "usage": {
                "prompt_tokens": 220,
                "completion_tokens": 50,
                "prompt_tokens_details": {"cached_tokens": 100},
            },
        }
    )
    role = llm_settings.role(REQUEST.role)
    usage = Usage(role.model, 220, 50, 100)
    assert _live(llm_settings, live_dependencies).complete(
        REQUEST
    ) == LlmReply(REPLY, usage)
    request = live_dependencies.open.call_args.args[0]
    assert request.full_url == f"{ENDPOINT}{V1_PATH}/chat/completions"
    assert request.get_method() == "POST"
    headers = {name.lower(): value for name, value in request.header_items()}
    assert headers == {
        "api-key": DUMMY_KEY,
        "content-type": "application/json",
    }
    assert json.loads(request.data) == {
        "model": role.deployment,
        "messages": [
            {"role": "system", "content": REQUEST.system},
            {"role": "user", "content": REQUEST.user},
        ],
        "max_completion_tokens": role.max_output_tokens,
        "reasoning_effort": role.reasoning_effort,
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": REQUEST.schema_name,
                "schema": REQUEST.schema,
                "strict": True,
            },
        },
    }
    assert live_dependencies.mock_calls == [
        call.reserve(
            Usage(role.model, ESTIMATED_INPUT_TOKENS, role.max_output_tokens),
            REQUEST.purpose,
        ),
        call.open(request, timeout=llm_settings.live_timeout_seconds),
        call.settle(sentinel.reservation, usage),
    ]


def test_budget_exhaustion_prevents_request(
    llm_settings: LlmSettings, live_dependencies: Mock
) -> None:
    """Propagate a budget failure before opening a request or charging it."""
    live_dependencies.reserve.side_effect = BudgetExceededError("daily cap")
    with pytest.raises(BudgetExceededError, match="daily cap"):
        _live(llm_settings, live_dependencies).complete(REQUEST)
    live_dependencies.open.assert_not_called()
    live_dependencies.settle.assert_not_called()
    live_dependencies.release.assert_not_called()


@pytest.mark.parametrize("prefix", ["Invalid key ", "x" * 290])
def test_http_error_redacts_key_and_releases_reservation(
    llm_settings: LlmSettings, live_dependencies: Mock, prefix: str
) -> None:
    """Release an HTTP refusal and redact the key before the 300-char cut."""
    detail = f"{prefix}{DUMMY_KEY} {'x' * 300}"
    live_dependencies.open.side_effect = HTTPError(
        ENDPOINT,
        401,
        "Unauthorized",
        {},
        io.BytesIO(detail.encode()),
    )
    with pytest.raises(LlmRefusedError) as caught:
        _live(llm_settings, live_dependencies).complete(REQUEST)
    assert isinstance(caught.value, LlmUnavailableError)
    expected = f"{prefix}[key] {'x' * 300}"[:300]
    assert str(caught.value) == f"Azure replied 401: {expected}"
    live_dependencies.reserve.assert_called_once()
    live_dependencies.release.assert_called_once_with(sentinel.reservation)
    live_dependencies.settle.assert_not_called()


@pytest.mark.parametrize(
    "error",
    [URLError("offline"), OSError("connection lost")],
)
def test_live_network_error(
    llm_settings: LlmSettings, live_dependencies: Mock, error: OSError
) -> None:
    """Keep the reservation when a connection failure leaves cost unknown."""
    live_dependencies.open.side_effect = error
    with pytest.raises(LlmUnavailableError, match="Azure unreachable"):
        _live(llm_settings, live_dependencies).complete(REQUEST)
    live_dependencies.reserve.assert_called_once()
    live_dependencies.settle.assert_not_called()
    live_dependencies.release.assert_not_called()


def test_live_invalid_response_json(
    llm_settings: LlmSettings, live_dependencies: Mock
) -> None:
    """Treat malformed response JSON as an upstream failure."""
    live_dependencies.open.return_value = io.BytesIO(b"invalid")
    with pytest.raises(LlmUnavailableError, match="Azure sent invalid JSON"):
        _live(llm_settings, live_dependencies).complete(REQUEST)
    live_dependencies.reserve.assert_called_once()
    live_dependencies.settle.assert_not_called()
    live_dependencies.release.assert_not_called()


@pytest.mark.parametrize("fields", [{}, {"usage": {"completion_tokens": 50}}])
def test_live_reply_without_prompt_usage_keeps_reservation(
    llm_settings: LlmSettings,
    live_dependencies: Mock,
    fields: dict[str, Any],
) -> None:
    """Return the reserved usage when Azure omits usage or prompt tokens."""
    live_dependencies.open.return_value = _response(
        {"choices": [{"message": {"content": json.dumps(REPLY)}}], **fields}
    )
    role = llm_settings.role(REQUEST.role)
    worst = Usage(role.model, ESTIMATED_INPUT_TOKENS, role.max_output_tokens)

    assert _live(llm_settings, live_dependencies).complete(
        REQUEST
    ) == LlmReply(REPLY, worst)
    live_dependencies.reserve.assert_called_once_with(worst, REQUEST.purpose)
    live_dependencies.settle.assert_not_called()
    live_dependencies.release.assert_not_called()


@pytest.mark.parametrize(
    ("choices", "message"),
    [
        ([], "had no message"),
        (None, "had no message"),
        ([{}], "had no message"),
        (
            [{"finish_reason": "length", "message": {}}],
            "hit max_output_tokens",
        ),
        (
            [{"message": {"refusal": "cannot help"}}],
            "the model refused: cannot help",
        ),
        ([{"message": {}}], "held no JSON object"),
    ],
)
def test_live_unusable_choice(
    llm_settings: LlmSettings,
    live_dependencies: Mock,
    choices: list[dict[str, Any]] | None,
    message: str,
) -> None:
    """Report unusable content and keep the reservation without usage."""
    live_dependencies.open.return_value = _response({"choices": choices})
    with pytest.raises(LlmReplyError, match=message):
        _live(llm_settings, live_dependencies).complete(REQUEST)
    role = llm_settings.role(REQUEST.role)
    live_dependencies.reserve.assert_called_once_with(
        Usage(role.model, ESTIMATED_INPUT_TOKENS, role.max_output_tokens),
        REQUEST.purpose,
    )
    live_dependencies.settle.assert_not_called()
    live_dependencies.release.assert_not_called()


def test_command_reads_output_file() -> None:
    """Substitute both paths, supply the prompt, and prefer the reply file."""

    def run(
        argv: list[str], **options: Any
    ) -> subprocess.CompletedProcess[str]:
        schema_arg, output_arg = argv[1:]
        schema_path = Path(schema_arg.removeprefix("--schema="))
        reply_path = Path(output_arg.removeprefix("--output="))
        assert argv[0] == "fake-command"
        assert (
            json.loads(schema_path.read_text(encoding="utf-8"))
            == REQUEST.schema
        )
        assert options == {
            "input": (
                f"{REQUEST.system}\n\n{REQUEST.user}\n\nReply with JSON only, "
                "matching this JSON Schema:\n"
                f"{json.dumps(REQUEST.schema, indent=2)}\n"
            ),
            "capture_output": True,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
            "timeout": 9,
            "check": False,
            "cwd": str(schema_path.parent),
            "env": {"PATH": "/bin"},
        }
        reply_path.write_text(json.dumps(REPLY), encoding="utf-8")
        return subprocess.CompletedProcess(argv, 0, stdout="not the reply")

    client = CommandLlmClient(
        ["fake-command", "--schema={schema}", "--output={output}"],
        9,
        run=run,
        environ={"PATH": "/bin"},
    )
    assert client.complete(REQUEST) == LlmReply(REPLY)


@pytest.mark.parametrize("file_option", [[], ["{output}"]])
def test_command_reads_stdout(file_option: list[str]) -> None:
    """Read stdout when a reply file was omitted or never created."""
    run = Mock(
        return_value=subprocess.CompletedProcess(
            [], 0, stdout=json.dumps(REPLY)
        )
    )
    client = CommandLlmClient(["fake-command", *file_option], 9, run=run)
    assert client.complete(REQUEST) == LlmReply(REPLY)
    run.assert_called_once()


@pytest.mark.parametrize("stderr", ["x" * 400 + "permission denied", None])
def test_command_nonzero_exit(stderr: str | None) -> None:
    """Include the exit code and only the tail of any stderr."""
    run = Mock(return_value=subprocess.CompletedProcess([], 2, stderr=stderr))
    with pytest.raises(LlmUnavailableError, match="exited 2") as caught:
        CommandLlmClient(["fake-command"], 9, run=run).complete(REQUEST)
    if stderr:
        assert str(caught.value).endswith("permission denied")
        assert stderr not in str(caught.value)


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (
            subprocess.TimeoutExpired(["fake-command", "--token=x1y2z3"], 9),
            "'fake-command' took longer than 9 seconds",
        ),
        (OSError("unavailable"), "'fake-command' couldn't start"),
    ],
)
def test_command_could_not_run(error: Exception, message: str) -> None:
    """Wrap startup failures and timeouts, naming only the program."""
    with pytest.raises(LlmUnavailableError, match=message) as caught:
        CommandLlmClient(
            ["fake-command"], 9, run=Mock(side_effect=error)
        ).complete(REQUEST)
    assert "x1y2z3" not in str(caught.value)
    # A timeout's own text repeats the command line, so it's dropped.
    timed_out = isinstance(error, subprocess.TimeoutExpired)
    assert caught.value.__cause__ is (None if timed_out else error)


def test_empty_command_stdout() -> None:
    """Report a successful command that returned no usable reply."""
    run = Mock(return_value=subprocess.CompletedProcess([], 0))
    with pytest.raises(LlmReplyError, match="held no JSON object"):
        CommandLlmClient(["fake-command"], 9, run=run).complete(REQUEST)


@pytest.fixture
def replay_path(tmp_path: Path) -> Path:
    """Write two synthetic replies with different purposes."""
    path = tmp_path / "source.json"
    path.write_text(
        json.dumps(
            {
                "exchanges": [
                    {"purpose": "smoke", "reply": REPLY},
                    {"purpose": "second", "reply": {"reply": "next"}},
                ]
            }
        ),
        encoding="utf-8",
    )
    return path


def test_replay_order_and_exhaustion(replay_path: Path) -> None:
    """Return replies in file order and report when there are no more."""
    client = ReplayLlmClient(replay_path)
    assert client.complete(REQUEST) == LlmReply(REPLY)
    assert client.complete(replace(REQUEST, purpose="second")) == LlmReply(
        {"reply": "next"}
    )
    with pytest.raises(ReplayExhaustedError, match="has no more replies"):
        client.complete(REQUEST)


def test_replay_purpose_mismatch(replay_path: Path) -> None:
    """Report both purposes when the next recorded call differs."""
    with pytest.raises(
        ReplayExhaustedError,
        match="expected a build call, the recording has smoke",
    ):
        ReplayLlmClient(replay_path).complete(
            replace(REQUEST, purpose="build")
        )


def test_recording_writes_replayable_exchanges(tmp_path: Path) -> None:
    """Write every exchange with its prompt digest to a new directory."""
    path = tmp_path / "new" / "recording.json"
    inner = Mock()
    inner.complete.side_effect = [
        LlmReply(REPLY, Usage("model", 1, 2)),
        LlmReply({"reply": "next"}),
    ]
    recording = RecordingLlmClient(inner, path)
    second = replace(REQUEST, purpose="second", user="Next")
    assert recording.complete(REQUEST) == LlmReply(REPLY, Usage("model", 1, 2))
    assert recording.complete(second) == LlmReply({"reply": "next"})
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "exchanges": [
            {
                "role": req.role,
                "purpose": req.purpose,
                "prompt_sha256": hashlib.sha256(req.user.encode()).hexdigest(),
                "reply": data,
            }
            for req, data in [(REQUEST, REPLY), (second, {"reply": "next"})]
        ],
    }
    replay = ReplayLlmClient(path)
    assert replay.complete(REQUEST) == LlmReply(REPLY)
    assert replay.complete(second) == LlmReply({"reply": "next"})


def test_llm_mode() -> None:
    """Default to fake, normalize named modes, and reject unknown values."""
    assert llm_mode({}) == DEFAULT_MODE
    assert llm_mode({LLM_MODE: f" {REPLAY_MODE.upper()} "}) == REPLAY_MODE
    with pytest.raises(
        ConfigError, match="LLM_MODE must be one of .*'unknown'"
    ):
        llm_mode({LLM_MODE: "unknown"})


def test_build_fake_client(llm_settings: LlmSettings) -> None:
    """Disable generation by default without making a ledger."""
    ledger_factory = Mock()
    with pytest.raises(
        GenerationDisabledError, match="no campaigns are generated"
    ):
        build_llm_client(llm_settings, ledger_factory, environ={})
    ledger_factory.assert_not_called()


def test_build_rejects_unknown_explicit_mode(
    llm_settings: LlmSettings,
) -> None:
    """Reject an unknown mode before making a ledger."""
    ledger_factory = Mock()
    with pytest.raises(ConfigError, match="unknown LLM mode 'unknown'"):
        build_llm_client(
            llm_settings, ledger_factory, mode="unknown", environ={}
        )
    ledger_factory.assert_not_called()


def test_build_replay_client(
    llm_settings: LlmSettings, replay_path: Path, tmp_path: Path
) -> None:
    """Select replay from an injected mapping and optionally record it."""
    ledger_factory = Mock()
    environ = {LLM_MODE: REPLAY_MODE, LLM_REPLAY_FILE: str(replay_path)}
    client = build_llm_client(llm_settings, ledger_factory, environ=environ)
    assert isinstance(client, ReplayLlmClient)
    assert client.complete(REQUEST) == LlmReply(REPLY)

    path = tmp_path / "record.json"
    recording = build_llm_client(
        llm_settings, ledger_factory, record_to=path, environ=environ
    )
    assert isinstance(recording, RecordingLlmClient)
    assert recording.complete(REQUEST) == LlmReply(REPLY)
    assert ReplayLlmClient(path).complete(REQUEST) == LlmReply(REPLY)
    ledger_factory.assert_not_called()


def test_build_replay_requires_path(llm_settings: LlmSettings) -> None:
    """Give a configuration error when replay has no file."""
    ledger_factory = Mock()
    with pytest.raises(ConfigError, match="needs LLM_REPLAY_FILE"):
        build_llm_client(
            llm_settings, ledger_factory, mode=REPLAY_MODE, environ={}
        )
    ledger_factory.assert_not_called()


def test_build_command_client(llm_settings: LlmSettings) -> None:
    """Construct the command client without invoking it or making a ledger."""
    ledger_factory = Mock()
    client = build_llm_client(
        llm_settings, ledger_factory, mode=COMMAND_MODE, environ={}
    )
    assert isinstance(client, CommandLlmClient)
    ledger_factory.assert_not_called()


@pytest.mark.parametrize(
    ("environ", "message"),
    [
        ({}, "need LLM_MODE set to live"),
        (
            {CONFIRM_LIVE: LIVE_CONFIRMATION, AZURE_ENDPOINT: ENDPOINT},
            "need LLM_MODE set to live",
        ),
        ({LLM_MODE: LIVE_MODE}, "set CONFIRM_LIVE"),
        (
            {LLM_MODE: LIVE_MODE, CONFIRM_LIVE: LIVE_CONFIRMATION},
            "needs AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_API_KEY",
        ),
        (
            {
                LLM_MODE: LIVE_MODE,
                CONFIRM_LIVE: LIVE_CONFIRMATION,
                AZURE_ENDPOINT: ENDPOINT,
            },
            "needs AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_API_KEY",
        ),
    ],
)
def test_build_live_requires_confirmation_and_credentials(
    llm_settings: LlmSettings, environ: dict[str, str], message: str
) -> None:
    """Reject incomplete injected live configuration before making a ledger."""
    ledger_factory = Mock()
    with pytest.raises(LiveModeNotConfirmedError, match=message):
        build_llm_client(
            llm_settings, ledger_factory, mode=LIVE_MODE, environ=environ
        )
    ledger_factory.assert_not_called()


def test_build_live_client(llm_settings: LlmSettings) -> None:
    """Construct a live client with dummy credentials and an inert ledger."""
    ledger_factory = Mock(return_value=Mock(spec=BudgetLedger))
    client = build_llm_client(
        llm_settings,
        ledger_factory,
        mode=LIVE_MODE,
        environ={
            LLM_MODE: LIVE_MODE,
            CONFIRM_LIVE: LIVE_CONFIRMATION,
            AZURE_ENDPOINT: ENDPOINT,
            AZURE_KEY: DUMMY_KEY,
        },
    )
    assert isinstance(client, LiveLlmClient)
    ledger_factory.assert_called_once_with()


def test_default_live_opener_refuses_redirects(
    llm_settings: LlmSettings, live_dependencies: Mock
) -> None:
    """Return no redirect request from the default opener's handler."""
    client = LiveLlmClient(
        ENDPOINT, DUMMY_KEY, llm_settings, live_dependencies
    )
    handler = next(
        handler
        for handler in client._open.__self__.handlers
        if isinstance(handler, HTTPRedirectHandler)
    )
    assert (
        handler.redirect_request(
            Request(ENDPOINT), None, 302, "Found", {}, "https://other.invalid"
        )
        is None
    )


def test_server_error_keeps_the_reservation(
    llm_settings: LlmSettings, live_dependencies: Mock
) -> None:
    """A 5xx may come after Azure did the work, so its charge stays."""
    live_dependencies.open.side_effect = HTTPError(
        ENDPOINT, 504, "Gateway Timeout", {}, io.BytesIO(b"late")
    )
    with pytest.raises(LlmUnavailableError) as caught:
        _live(llm_settings, live_dependencies).complete(REQUEST)
    assert not isinstance(caught.value, LlmRefusedError)
    live_dependencies.release.assert_not_called()
    live_dependencies.settle.assert_not_called()


def test_estimate_is_an_upper_bound_for_dense_text() -> None:
    """Multi-byte text still can't make the estimate fall short."""
    dense = replace(REQUEST, user="\u732b" * 1000)
    assert _estimated_input_tokens(dense) >= 3000


def test_recording_replays_unusable_replies(tmp_path: Path) -> None:
    """An unusable reply is recorded, and replay raises it in sequence."""
    inner = Mock()
    inner.complete.side_effect = LlmReplyError("no JSON")
    path = tmp_path / "recording.json"
    with pytest.raises(LlmReplyError):
        RecordingLlmClient(inner, path).complete(REQUEST)

    with pytest.raises(LlmReplyError, match="no JSON"):
        ReplayLlmClient(path).complete(REQUEST)


@pytest.mark.parametrize(
    "error", [TimeoutError("slow"), URLError(TimeoutError())]
)
def test_timeout_says_where_to_raise_it(
    llm_settings: LlmSettings, live_dependencies: Mock, error: OSError
) -> None:
    """A slow Azure reply names the setting that controls the wait."""
    live_dependencies.open.side_effect = error
    with pytest.raises(LlmUnavailableError, match="timeout_seconds"):
        _live(llm_settings, live_dependencies).complete(REQUEST)
    live_dependencies.release.assert_not_called()


def test_command_uses_each_jobs_model_and_effort(
    llm_settings: LlmSettings,
) -> None:
    """{model} and {effort} become the calling job's settings."""
    seen: list[list[str]] = []

    def run(argv: list[str], **_: Any) -> subprocess.CompletedProcess:
        seen.append(argv)
        return subprocess.CompletedProcess(argv, 0, json.dumps(REPLY), "")

    client = CommandLlmClient(
        ["tool", "--model", "{model}", "effort={effort}"],
        9,
        run=run,
        settings=llm_settings,
    )
    client.complete(REQUEST)
    role = llm_settings.role(REQUEST.role)
    assert seen[0] == [
        "tool",
        "--model",
        role.model,
        f"effort={role.reasoning_effort}",
    ]


def _backend_settings(
    llm_settings: LlmSettings, **changes: Any
) -> LlmSettings:
    """Return ``llm_settings`` with a changed local command backend."""
    command = replace(llm_settings.command_settings, **changes)
    return replace(llm_settings, command_settings=command)


def test_command_backend_roles_and_wrapped_reply(
    llm_settings: LlmSettings,
) -> None:
    """Use the backend's own model per job and unwrap its JSON reply."""
    seen: list[list[str]] = []

    def run(argv: list[str], **options: Any) -> subprocess.CompletedProcess:
        seen.append(argv)
        prompt = Path(options["cwd"], "prompt.md").read_text(encoding="utf-8")
        assert prompt == options["input"]
        wrapper = {"result": "chatter", "structured_output": REPLY}
        return subprocess.CompletedProcess(argv, 0, json.dumps(wrapper), "")

    settings = _backend_settings(
        llm_settings,
        backend="claude",
        roles={"plan": CommandRole("opus", "high")},
        reply_fields=("structured_output", "result"),
    )
    client = CommandLlmClient(
        ["tool", "{model}", "{effort}", "{schema_json}", "{prompt}"],
        9,
        run=run,
        settings=settings,
        which=lambda name: f"/bin/{name}.cmd",
    )
    assert client.complete(PLAN_REQUEST) == LlmReply(REPLY)
    program, model, effort, schema, prompt_path = seen[0]
    assert (program, model, effort) == ("/bin/tool.cmd", "opus", "high")
    assert json.loads(schema) == PLAN_REQUEST.schema
    assert prompt_path.endswith("prompt.md")


@pytest.mark.parametrize(
    ("wrapper", "reply"),
    [
        ({"structured_output": None, "result": json.dumps(REPLY)}, REPLY),
        ({"structured_output": "", "result": f"x {json.dumps(REPLY)}"}, REPLY),
    ],
)
def test_command_reply_from_later_field(
    llm_settings: LlmSettings, wrapper: dict, reply: dict
) -> None:
    """Fall back to the next field that holds a JSON object."""

    def run(argv: list[str], **_: Any) -> subprocess.CompletedProcess:
        return subprocess.CompletedProcess(argv, 0, json.dumps(wrapper), "")

    settings = _backend_settings(
        llm_settings, reply_fields=("structured_output", "result")
    )
    client = CommandLlmClient(["tool"], 9, run=run, settings=settings)
    assert client.complete(REQUEST) == LlmReply(reply)


@pytest.mark.parametrize(
    ("wrapper", "message"),
    [
        ({"result": "Not logged in"}, "none of structured_output, result: "),
        ({"other": 1}, "none of structured_output, result$"),
    ],
)
def test_command_wrapped_reply_missing(
    llm_settings: LlmSettings, wrapper: dict, message: str
) -> None:
    """Say which fields were missing, with the tool's own message."""

    def run(argv: list[str], **_: Any) -> subprocess.CompletedProcess:
        return subprocess.CompletedProcess(argv, 0, json.dumps(wrapper), "")

    settings = _backend_settings(
        llm_settings, reply_fields=("structured_output", "result")
    )
    client = CommandLlmClient(["tool"], 9, run=run, settings=settings)
    with pytest.raises(LlmReplyError, match=message):
        client.complete(REQUEST)


def test_command_backend_without_the_job(llm_settings: LlmSettings) -> None:
    """Name the backend whose roles table lacks the calling job."""
    settings = _backend_settings(
        llm_settings,
        backend="gemini",
        roles={"plan": CommandRole("g", "high")},
    )
    client = CommandLlmClient(
        ["tool", "{model}"], 9, run=subprocess.run, settings=settings
    )
    with pytest.raises(ConfigError, match=r"gemini\.roles\] has no 'build'"):
        client.complete(replace(PLAN_REQUEST, role="build"))


def test_command_not_installed() -> None:
    """Say the tool is missing and how to pick another."""

    def run(*_: Any, **__: Any) -> subprocess.CompletedProcess:
        raise FileNotFoundError("missing-tool")

    client = CommandLlmClient(["missing-tool"], 9, run=run)
    with pytest.raises(LlmUnavailableError, match="isn't installed"):
        client.complete(REQUEST)


def test_command_never_sees_the_apps_secrets() -> None:
    """Azure and app secrets stay out of the tool's env and its errors."""
    environ = {
        "PATH": "/bin",
        "HOME": "/home/player",
        "AZURE_OPENAI_API_KEY": DUMMY_KEY,
        "AZURE_OPENAI_ENDPOINT": ENDPOINT,
        "azure_other": "lower-case-azure",
        "CONFIRM_LIVE": "yes",
        "SECRET_KEY": "flask-secret-value",
        "DATABASE_URL": "postgresql://rokos:db-password@db/rokos",
    }
    seen: dict[str, Any] = {}

    def run(argv: list[str], **options: Any) -> subprocess.CompletedProcess:
        seen.update(options["env"])
        return subprocess.CompletedProcess(
            argv, 1, "", f"bad request using {DUMMY_KEY} flask-secret-value"
        )

    client = CommandLlmClient(["tool"], 9, run=run, environ=environ)
    with pytest.raises(LlmUnavailableError) as raised:
        client.complete(REQUEST)

    assert seen == {"PATH": "/bin", "HOME": "/home/player"}
    assert DUMMY_KEY not in str(raised.value)
    assert "flask-secret-value" not in str(raised.value)
    assert "[secret]" in str(raised.value)


def test_short_secret_is_still_redacted() -> None:
    """A withheld password of any length never shows in an error."""

    def run(argv: list[str], **_: Any) -> subprocess.CompletedProcess:
        return subprocess.CompletedProcess(argv, 1, "", "login pw=Qz9 failed")

    client = CommandLlmClient(
        ["tool"],
        9,
        run=run,
        environ={"POSTGRES_PASSWORD": "Qz9", "CONFIRM_LIVE": "yes"},
    )
    with pytest.raises(LlmUnavailableError) as raised:
        client.complete(REQUEST)

    assert "Qz9" not in str(raised.value)
    assert "pw=[secret]" in str(raised.value)


def test_timeout_traceback_hides_the_command() -> None:
    """The printed traceback of a timeout never shows the command line."""

    def run(argv: list[str], **_: Any) -> subprocess.CompletedProcess:
        raise subprocess.TimeoutExpired([*argv, "--token=x1y2z3"], 9)

    client = CommandLlmClient(["tool"], 9, run=run)
    with pytest.raises(LlmUnavailableError) as raised:
        client.complete(REQUEST)

    shown = "".join(traceback.format_exception(raised.value))
    assert "x1y2z3" not in shown
    assert "took longer than 9 seconds" in shown


def test_wrapped_error_is_redacted(llm_settings: LlmSettings) -> None:
    """A tool's own error text never repeats a withheld secret."""

    def run(argv: list[str], **_: Any) -> subprocess.CompletedProcess:
        wrapper = {"result": "auth failed for flask-secret-value"}
        return subprocess.CompletedProcess(argv, 0, json.dumps(wrapper), "")

    settings = _backend_settings(
        llm_settings, reply_fields=("structured_output",)
    )
    client = CommandLlmClient(
        ["tool"],
        9,
        run=run,
        settings=settings,
        environ={"SECRET_KEY": "flask-secret-value"},
    )
    with pytest.raises(LlmReplyError, match=r"auth failed for \[secret\]"):
        client.complete(REQUEST)


def test_managed_identity_uses_only_bearer_header(
    llm_settings: LlmSettings,
    live_dependencies: Mock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Select managed identity without a key and send the token to Azure."""
    identity = Mock(
        return_value=_response(
            {"access_token": "dummy.token", "expires_on": "9999999999"}
        )
    )
    live_dependencies.open.return_value = _response(
        {"choices": [{"message": {"content": json.dumps(REPLY)}}]}
    )
    monkeypatch.setattr(azure_identity, "_OPEN_IMDS", identity)
    # Replace the transport at construction so this test cannot call Azure.
    monkeypatch.setattr(
        client_module,
        "LiveLlmClient",
        lambda *args, **kwargs: LiveLlmClient(
            *args, opener=live_dependencies.open, **kwargs
        ),
    )
    llm = build_llm_client(
        llm_settings,
        lambda: live_dependencies,
        mode=LIVE_MODE,
        environ={
            LLM_MODE: LIVE_MODE,
            CONFIRM_LIVE: LIVE_CONFIRMATION,
            AZURE_ENDPOINT: ENDPOINT,
            "AZURE_OPENAI_AUTH": "managed-identity",
        },
    )
    assert llm.complete(REQUEST).data == REPLY
    identity.assert_called_once()
    request = live_dependencies.open.call_args.args[0]
    assert request.get_header("Authorization") == "Bearer dummy.token"
    assert not any(name.lower() == "api-key" for name in request.headers)


@pytest.mark.parametrize(
    ("auth", "confirmation", "endpoint", "message"),
    [
        ("unknown", LIVE_CONFIRMATION, ENDPOINT, "must be empty or managed"),
        ("managed-identity", "", ENDPOINT, "CONFIRM_LIVE"),
        ("managed-identity", LIVE_CONFIRMATION, "", "AZURE_OPENAI_ENDPOINT"),
    ],
)
def test_invalid_live_auth_selection(
    llm_settings: LlmSettings,
    auth: str,
    confirmation: str,
    endpoint: str,
    message: str,
) -> None:
    """Reject incomplete or unknown auth without building a ledger."""
    ledger_factory = Mock()
    with pytest.raises(LiveModeNotConfirmedError, match=message):
        build_llm_client(
            llm_settings,
            ledger_factory,
            mode=LIVE_MODE,
            environ={
                LLM_MODE: LIVE_MODE,
                CONFIRM_LIVE: confirmation,
                AZURE_ENDPOINT: endpoint,
                AZURE_KEY: DUMMY_KEY,
                "AZURE_OPENAI_AUTH": auth,
            },
        )
    ledger_factory.assert_not_called()


def test_identity_failure_releases_budget_reservation(
    llm_settings: LlmSettings, live_dependencies: Mock
) -> None:
    """Return the reservation when token retrieval fails before a POST."""
    client = LiveLlmClient(
        ENDPOINT,
        "",
        llm_settings,
        live_dependencies,
        live_dependencies.open,
        token_provider=Mock(side_effect=LlmUnavailableError("Unavailable.")),
    )
    with pytest.raises(LlmUnavailableError, match="Unavailable"):
        client.complete(REQUEST)
    live_dependencies.open.assert_not_called()
    live_dependencies.release.assert_called_once_with(sentinel.reservation)


def test_managed_identity_error_redacts_the_token(
    llm_settings: LlmSettings, live_dependencies: Mock
) -> None:
    """Keep the bearer token out of an echoed Azure error body."""
    token = "dummy.token"
    live_dependencies.open.side_effect = HTTPError(
        ENDPOINT,
        401,
        "Unauthorized",
        {},
        io.BytesIO(f"bad credential {token}".encode()),
    )
    client = LiveLlmClient(
        ENDPOINT,
        "",
        llm_settings,
        live_dependencies,
        live_dependencies.open,
        token_provider=lambda: token,
    )
    with pytest.raises(LlmRefusedError) as caught:
        client.complete(REQUEST)
    assert str(caught.value) == "Azure replied 401: bad credential [token]"
    live_dependencies.release.assert_called_once_with(sentinel.reservation)
