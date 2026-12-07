"""
File: client.py
Description: LLM clients for each LLM_MODE. "fake" never generates.
    "replay" plays back recorded replies (tests). "command" pipes each
    prompt to a local command such as Codex, for free dry runs. "live"
    calls Azure OpenAI's v1 chat completions with a strict JSON Schema,
    and only after the budget ledger allows it; every live call's usage is
    recorded. Any client can be wrapped to record replies for replay.
Author(s): Tyler Black
"""

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from http import HTTPStatus
from pathlib import Path
from typing import Any, Protocol

from src.business.config_files import ConfigError
from src.business.llm.azure_identity import ManagedIdentityToken, NoRedirects
from src.business.llm.budget import BudgetLedger, Usage
from src.business.llm.errors import LlmError as LlmError
from src.business.llm.errors import LlmUnavailableError as LlmUnavailableError
from src.business.llm.settings import (
    LLM_CONFIG,
    LlmSettings,
    RoleSettings,
)

MODES = ("fake", "replay", "command", "live")
DEFAULT_MODE = "fake"
V1_PATH = "/openai/v1"
# The most of a command's or Azure's error text we repeat in a message.
ERROR_SNIPPET = 300
# The value CONFIRM_LIVE must hold before anything calls Azure.
LIVE_CONFIRMATION = "yes"
# Never handed to a local command (it runs a third-party AI tool): the
# Azure settings and this app's own secrets. Everything else stays, since
# each tool needs its own sign-in, home folder, and proxy settings.
WITHHELD_VARIABLES = (
    "CONFIRM_LIVE",
    "SECRET_KEY",
    "DATABASE_URL",
    "TEST_DATABASE_URL",
    "POSTGRES_PASSWORD",
)
WITHHELD_PREFIXES = ("AZURE_",)
# Withheld but not secret: its value ("yes") is redacted from nothing.
NOT_SECRET = "CONFIRM_LIVE"


def _withheld(name: str) -> bool:
    """Return True if a variable must not reach a local command."""
    upper = name.upper()
    return upper in WITHHELD_VARIABLES or upper.startswith(WITHHELD_PREFIXES)


# Every token is at least one byte, so a prompt's UTF-8 size is a true
# upper bound on its input tokens; this covers the chat formatting around it.
MESSAGE_OVERHEAD_TOKENS = 100


_OPEN_WITHOUT_REDIRECTS = urllib.request.build_opener(NoRedirects()).open


class LlmRefusedError(LlmUnavailableError):
    """Azure refused the call with a 4xx error, so it cost nothing."""


class LlmReplyError(LlmError):
    """The model answered, but not with JSON that fits the schema."""


class GenerationDisabledError(LlmError):
    """LLM_MODE is fake (the default), so nothing may be generated."""


class LiveModeNotConfirmedError(LlmError):
    """Live mode was asked for without the confirmation and credentials."""


class ReplayExhaustedError(LlmError):
    """A replay file ran out of replies, or the next one doesn't fit."""


@dataclass(frozen=True)
class LlmRequest:
    """One call: which job it is, the messages, and the reply's schema."""

    role: str
    purpose: str
    system: str
    user: str
    schema_name: str
    schema: dict[str, Any]


@dataclass(frozen=True)
class LlmReply:
    """The parsed JSON reply, and its token usage when it cost money."""

    data: dict[str, Any]
    usage: Usage | None = None


class LlmClient(Protocol):
    """Anything that can answer an ``LlmRequest``."""

    def complete(self, request: LlmRequest) -> LlmReply:
        """Return the model's reply to ``request``."""


def parse_json_reply(text: str) -> dict[str, Any]:
    """Return the JSON object in ``text``, tolerating a Markdown fence.

    Args:
        text: The model's reply.

    Returns:
        The parsed object.

    Raises:
        LlmReplyError: If the reply isn't one JSON object.
    """
    body = text.strip()
    if body.startswith("```"):
        body = body.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        data = _embedded_object(body)
    if not isinstance(data, dict):
        raise LlmReplyError("the reply wasn't a JSON object")
    return data


def _embedded_object(text: str) -> Any:
    """Parse the outermost ``{...}`` in text that has prose around it."""
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end < start:
        raise LlmReplyError("the reply held no JSON object")
    try:
        return json.loads(text[start : end + 1])
    except json.JSONDecodeError as error:
        raise LlmReplyError(f"the reply wasn't valid JSON: {error}") from error


def _fill(part: str, values: dict[str, str]) -> str:
    """Replace each placeholder in one command-line argument."""
    for placeholder, value in values.items():
        part = part.replace(placeholder, value)
    return part


def _is_timeout(error: OSError) -> bool:
    """Return True if ``error`` (or the reason it wraps) is a timeout."""
    reason = getattr(error, "reason", None)
    return isinstance(error, TimeoutError) or isinstance(reason, TimeoutError)


def _estimated_input_tokens(request: LlmRequest) -> int:
    """Return an upper bound on a request's input tokens."""
    text = request.system + request.user + json.dumps(request.schema)
    return len(text.encode()) + MESSAGE_OVERHEAD_TOKENS


def chat_completions_url(endpoint: str) -> str:
    """Return the v1 chat completions URL for an Azure endpoint.

    Args:
        endpoint: ``https://<resource>.openai.azure.com``, with or without
            a trailing ``/openai/v1``.

    Returns:
        The full chat completions URL.

    Raises:
        LiveModeNotConfirmedError: If the endpoint isn't an https URL.
    """
    base = endpoint.strip().rstrip("/")
    if not base.startswith("https://"):
        raise LiveModeNotConfirmedError(
            "AZURE_OPENAI_ENDPOINT must be an https:// URL"
        )
    if not base.endswith(V1_PATH):
        base += V1_PATH
    return base + "/chat/completions"


class LiveLlmClient:
    """Calls Azure OpenAI. The ledger checks and records every call."""

    def __init__(
        self,
        endpoint: str,
        api_key: str,
        settings: LlmSettings,
        ledger: BudgetLedger,
        opener: Callable[..., Any] = _OPEN_WITHOUT_REDIRECTS,
        *,
        token_provider: Callable[[], str] | None = None,
    ) -> None:
        """Call Azure with the selected credential and the ledger's caps."""
        self._url = chat_completions_url(endpoint)
        self._api_key = api_key
        self._token_provider = token_provider
        self._settings = settings
        self._ledger = ledger
        self._open = opener

    def complete(self, request: LlmRequest) -> LlmReply:
        """Reserve the call's worst case, send it, and settle the cost.

        Args:
            request: The call to make.

        Returns:
            The parsed reply and its usage.

        Raises:
            BudgetExceededError: If the worst case would cross a cap
                (nothing is sent).
            UnknownModelPriceError: If the role's model has no price.
            LlmUnavailableError: If Azure can't be reached or errors.
            LlmReplyError: If the reply is cut off, refused, or not JSON.
        """
        role = self._settings.role(request.role)
        worst = Usage(
            model=role.model,
            tokens_in=_estimated_input_tokens(request),
            tokens_out=role.max_output_tokens,
        )
        reservation = self._ledger.reserve(worst, request.purpose)
        try:
            reply = self._post(self._body(request, role))
        except LlmRefusedError:
            self._ledger.release(reservation)
            raise
        # On a timeout the reservation stays: Azure may have charged it.
        usage = self._usage(reply, role.model)
        if usage is not None:
            self._ledger.settle(reservation, usage)
        return LlmReply(self._content(reply), usage or worst)

    @staticmethod
    def _body(request: LlmRequest, role: RoleSettings) -> dict[str, Any]:
        """Return the chat completions request body."""
        return {
            "model": role.deployment,
            "messages": [
                {"role": "system", "content": request.system},
                {"role": "user", "content": request.user},
            ],
            "max_completion_tokens": role.max_output_tokens,
            "reasoning_effort": role.reasoning_effort,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": request.schema_name,
                    "schema": request.schema,
                    "strict": True,
                },
            },
        }

    def _credential(self) -> tuple[dict[str, str], str, str]:
        """Return the auth header, its secret, and the secret's redaction.

        Raises:
            LlmRefusedError: If no managed-identity token is available
                (nothing was sent, so nothing was charged).
        """
        if self._token_provider is None:
            return {"api-key": self._api_key}, self._api_key, "[key]"
        try:
            token = self._token_provider()
        except LlmUnavailableError as error:
            raise LlmRefusedError(str(error)) from error
        return {"Authorization": f"Bearer {token}"}, token, "[token]"

    def _post(self, body: dict[str, Any]) -> dict[str, Any]:
        """POST ``body`` and return the decoded reply."""
        auth, secret, redacted = self._credential()
        http_request = urllib.request.Request(
            self._url,
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json", **auth},
            method="POST",
        )
        try:
            with self._open(
                http_request, timeout=self._settings.live_timeout_seconds
            ) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as error:
            # Redact before cutting, so no piece of the secret survives.
            detail = error.read().decode(errors="replace")
            detail = detail.replace(secret, redacted)[:ERROR_SNIPPET]
            message = f"Azure replied {error.code}: {detail}"
            # A 4xx is refused before any work; a 5xx (a gateway timeout)
            # may come after Azure did the work, so it keeps its charge.
            if (
                HTTPStatus.BAD_REQUEST
                <= error.code
                < (HTTPStatus.INTERNAL_SERVER_ERROR)
            ):
                raise LlmRefusedError(message) from error
            raise LlmUnavailableError(message) from error
        except (urllib.error.URLError, OSError) as error:
            if _is_timeout(error):
                raise LlmUnavailableError(
                    "Azure took longer than "
                    f"{self._settings.live_timeout_seconds:g} seconds to "
                    "answer (raise [live] timeout_seconds in "
                    "config/llm.toml)"
                ) from error
            raise LlmUnavailableError(f"Azure unreachable: {error}") from error
        except json.JSONDecodeError as error:
            raise LlmUnavailableError("Azure sent invalid JSON") from error

    @staticmethod
    def _usage(reply: dict[str, Any], model: str) -> Usage | None:
        """Return the token usage Azure reported, or None if it didn't."""
        usage = reply.get("usage")
        if not isinstance(usage, dict) or "prompt_tokens" not in usage:
            return None
        details = usage.get("prompt_tokens_details") or {}
        return Usage(
            model=model,
            tokens_in=int(usage["prompt_tokens"]),
            tokens_out=int(usage.get("completion_tokens", 0)),
            cached_tokens_in=int(details.get("cached_tokens") or 0),
        )

    @staticmethod
    def _content(reply: dict[str, Any]) -> dict[str, Any]:
        """Return the parsed JSON message, or explain why there is none."""
        try:
            choice = reply["choices"][0]
            message = choice["message"]
        except (KeyError, IndexError, TypeError) as error:
            raise LlmReplyError("Azure's reply had no message") from error
        if choice.get("finish_reason") == "length":
            raise LlmReplyError(
                "the reply hit max_output_tokens and was cut off"
            )
        if message.get("refusal"):
            raise LlmReplyError(f"the model refused: {message['refusal']}")
        return parse_json_reply(message.get("content") or "")


class CommandLlmClient:
    """Pipes each prompt to a local command (a free dry run, no ledger)."""

    def __init__(
        self,
        argv: list[str],
        timeout: float,
        run: Callable[..., subprocess.CompletedProcess] = subprocess.run,
        settings: LlmSettings | None = None,
        which: Callable[[str], str | None] = shutil.which,
        environ: Mapping[str, str] | None = None,
    ) -> None:
        """Run ``argv`` per call; see config/llm.toml [command].

        With ``settings``, ``{model}`` and ``{effort}`` in ``argv`` become
        the calling job's model and effort: from the backend's own roles
        table, else from llm.toml's [roles], so a Codex dry run uses the
        same model per job as live mode would. ``which`` finds the
        program on PATH, so a Windows ``.cmd`` or ``.exe`` launcher works.
        The command gets ``environ`` (this process's environment by
        default) without the Azure settings or this app's secrets, and
        their values are redacted from any error it causes.
        """
        self._argv = argv
        self._timeout = timeout
        self._run = run
        self._settings = settings
        self._which = which
        environ = os.environ if environ is None else environ
        self._secrets = sorted(
            {
                value
                for name, value in environ.items()
                # Any length: a short password is still a password.
                if _withheld(name)
                and name.upper() != NOT_SECRET
                and value.strip()
            },
            key=len,
            reverse=True,
        )
        self._environ = {
            name: value
            for name, value in environ.items()
            if not _withheld(name)
        }

    def complete(self, request: LlmRequest) -> LlmReply:
        """Run the command with the prompt on stdin and parse its reply.

        The command runs from an empty temporary folder, so it never sees
        this repository or its agent instructions.

        Args:
            request: The call to make.

        Returns:
            The parsed reply (no usage: dry runs cost nothing here).

        Raises:
            LlmUnavailableError: If the command fails or times out.
            LlmReplyError: If it doesn't produce a JSON object.
        """
        prompt = (
            f"{request.system}\n\n{request.user}\n\nReply with JSON only, "
            "matching this JSON Schema:\n"
            f"{json.dumps(request.schema, indent=2)}\n"
        )
        uses_file = any("{output}" in part for part in self._argv)
        with tempfile.TemporaryDirectory() as folder:
            schema_file = Path(folder) / "schema.json"
            output_file = Path(folder) / "reply.txt"
            prompt_file = Path(folder) / "prompt.md"
            schema_file.write_text(
                json.dumps(request.schema), encoding="utf-8"
            )
            prompt_file.write_text(prompt, encoding="utf-8")
            values = {
                "{schema_json}": json.dumps(request.schema),
                "{schema}": str(schema_file),
                "{output}": str(output_file),
                "{prompt}": str(prompt_file),
                **self._role_values(request.role),
            }
            argv = [_fill(part, values) for part in self._argv]
            stdout = self._call(argv, prompt, folder)
            text = (
                output_file.read_text(encoding="utf-8")
                if uses_file and output_file.exists()
                else stdout
            )
        return LlmReply(self._unwrap(text))

    def _unwrap(self, text: str) -> dict[str, Any]:
        """Return the reply, taken from the tool's JSON wrapper if any.

        Tools such as Claude Code and agy print their own JSON object with
        the answer in a field; ``reply_fields`` names those fields.
        """
        fields = (
            self._settings.command_settings.reply_fields
            if self._settings is not None
            else ()
        )
        if not fields:
            return parse_json_reply(text)
        wrapper = parse_json_reply(text)
        for field in fields:
            value = wrapper.get(field)
            if isinstance(value, dict):
                return value
            if isinstance(value, str) and value.strip():
                try:
                    return parse_json_reply(value)
                except LlmReplyError:
                    continue
        detail = self._redact(
            str(wrapper.get("result") or wrapper.get("error") or "")
        )
        raise LlmReplyError(
            f"the command's reply had none of {', '.join(fields)}"
            + (f": {detail[:ERROR_SNIPPET]}" if detail else "")
        )

    def _redact(self, text: str) -> str:
        """Return ``text`` with every withheld secret's value removed."""
        for secret in self._secrets:
            text = text.replace(secret, "[secret]")
        return text

    def _role_values(self, role: str) -> dict[str, str]:
        """Return the job's ``{model}`` and ``{effort}``, if known."""
        if self._settings is None:
            return {}
        own = self._settings.command_settings.roles
        if own:
            if role not in own:
                raise ConfigError(
                    f"{LLM_CONFIG} [command.backends."
                    f"{self._settings.command_settings.backend}.roles] has "
                    f"no {role!r} job"
                )
            return {"{model}": own[role].model, "{effort}": own[role].effort}
        settings = self._settings.role(role)
        return {
            "{model}": settings.model,
            "{effort}": settings.reasoning_effort,
        }

    def _call(self, argv: list[str], prompt: str, folder: str) -> str:
        """Run the command in ``folder``; return its stdout or fail clearly."""
        program = self._which(argv[0]) or argv[0]
        try:
            completed = self._run(
                [program, *argv[1:]],
                input=prompt,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self._timeout,
                check=False,
                cwd=folder,
                env=self._environ,
            )
        except FileNotFoundError as error:
            raise LlmUnavailableError(
                f"{argv[0]!r} isn't installed or isn't on PATH. Install it, "
                "or pick another tool with BACKEND=codex|claude|gemini "
                "(HOW_TO_CONFIG.md section 7)"
            ) from error
        except subprocess.TimeoutExpired:
            # Name only the program: the full command line can hold values.
            # "from None": the timeout's own text repeats the command.
            raise LlmUnavailableError(
                f"{argv[0]!r} took longer than {self._timeout:g} seconds "
                "(raise [command] timeout_seconds in config/llm.toml)"
            ) from None
        except OSError as error:
            raise LlmUnavailableError(
                f"{argv[0]!r} couldn't start: "
                f"{self._redact(error.strerror or str(error))}"
            ) from error
        if completed.returncode != 0:
            # Redact before cutting, so no piece of a secret survives.
            tail = self._redact(completed.stderr or completed.stdout or "")
            tail = tail[-ERROR_SNIPPET:]
            raise LlmUnavailableError(
                f"the dry-run command exited {completed.returncode}: {tail}"
            )
        return completed.stdout or ""


class ReplayLlmClient:
    """Plays back recorded replies in order (for tests; costs nothing)."""

    def __init__(self, path: Path) -> None:
        """Load the recording at ``path`` (see RecordingLlmClient)."""
        self._exchanges = list(
            json.loads(path.read_text(encoding="utf-8"))["exchanges"]
        )

    def complete(self, request: LlmRequest) -> LlmReply:
        """Return the next recorded reply.

        Args:
            request: The call being made; its purpose must match.

        Returns:
            The recorded reply.

        Raises:
            ReplayExhaustedError: If none is left or it's for another job.
            LlmReplyError: If the recorded reply was unusable.
        """
        if not self._exchanges:
            raise ReplayExhaustedError("the replay file has no more replies")
        exchange = self._exchanges.pop(0)
        if exchange["purpose"] != request.purpose:
            raise ReplayExhaustedError(
                f"expected a {request.purpose} call, the recording has "
                f"{exchange['purpose']}"
            )
        if "error" in exchange:
            raise LlmReplyError(exchange["error"])
        return LlmReply(exchange["reply"])


class RecordingLlmClient:
    """Wraps a client and saves every reply so it can be replayed."""

    def __init__(self, inner: LlmClient, path: Path) -> None:
        """Record ``inner``'s replies to the JSON file at ``path``."""
        self._inner = inner
        self._path = path
        self._exchanges: list[dict[str, Any]] = []

    def complete(self, request: LlmRequest) -> LlmReply:
        """Answer with the inner client and save the exchange.

        Args:
            request: The call to make.

        Returns:
            The inner client's reply.
        """
        exchange: dict[str, Any] = {
            "role": request.role,
            "purpose": request.purpose,
            "prompt_sha256": hashlib.sha256(request.user.encode()).hexdigest(),
        }
        try:
            reply = self._inner.complete(request)
        except LlmReplyError as error:
            # Unusable replies are part of the sequence, so replay them too.
            exchange["error"] = str(error)
            self._save(exchange)
            raise
        exchange["reply"] = reply.data
        self._save(exchange)
        return reply

    def _save(self, exchange: dict[str, Any]) -> None:
        """Append ``exchange`` and rewrite the recording."""
        self._exchanges.append(exchange)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(
            json.dumps({"exchanges": self._exchanges}, indent=2) + "\n",
            encoding="utf-8",
        )


def llm_mode(environ: Mapping[str, str] | None = None) -> str:
    """Return LLM_MODE, defaulting to fake.

    Args:
        environ: Where to read it (the process environment by default).

    Returns:
        One of ``MODES``.

    Raises:
        ConfigError: If LLM_MODE isn't a known mode.
    """
    environ = os.environ if environ is None else environ
    mode = environ.get("LLM_MODE", DEFAULT_MODE).strip().lower()
    if mode not in MODES:
        raise ConfigError(f"LLM_MODE must be one of {MODES}, got {mode!r}")
    return mode


def build_llm_client(
    settings: LlmSettings,
    ledger_factory: Callable[[], BudgetLedger],
    mode: str | None = None,
    record_to: Path | None = None,
    environ: Mapping[str, str] | None = None,
) -> LlmClient:
    """Return the client for ``mode`` (LLM_MODE by default).

    Live mode also needs the CONFIRM_LIVE confirmation,
    AZURE_OPENAI_ENDPOINT, and either AZURE_OPENAI_API_KEY or
    AZURE_OPENAI_AUTH set to managed-identity in the environment.
    Nothing ever falls back to live.

    Args:
        settings: The parsed config/llm.toml.
        ledger_factory: Builds the budget ledger (live mode only).
        mode: The mode to use instead of LLM_MODE.
        record_to: Also save every reply to this replay file.
        environ: Where to read the mode, confirmation, and credentials
            (the process environment by default; tests pass a dict so
            they never change the real environment).

    Returns:
        The client.

    Raises:
        GenerationDisabledError: In fake mode.
        LiveModeNotConfirmedError: If live mode isn't fully set up.
        ConfigError: For replay mode without LLM_REPLAY_FILE.
    """
    environ = os.environ if environ is None else environ
    mode = mode or llm_mode(environ)
    if mode not in MODES:
        raise ConfigError(f"unknown LLM mode {mode!r}")
    if mode == "fake":
        raise GenerationDisabledError(
            "LLM_MODE is fake, so no campaigns are generated"
        )
    if mode == "replay":
        replay_file = environ.get("LLM_REPLAY_FILE")
        if not replay_file:
            raise ConfigError("LLM_MODE=replay needs LLM_REPLAY_FILE")
        client: LlmClient = ReplayLlmClient(Path(replay_file))
    elif mode == "command":
        client = CommandLlmClient(
            settings.command,
            settings.command_timeout_seconds,
            settings=settings,
        )
    else:
        client = _live_client(settings, ledger_factory, environ)
    return RecordingLlmClient(client, record_to) if record_to else client


def _live_client(
    settings: LlmSettings,
    ledger_factory: Callable[[], BudgetLedger],
    environ: Mapping[str, str],
) -> LiveLlmClient:
    """Return a live client, or say exactly what's missing."""
    if llm_mode(environ) != "live":
        raise LiveModeNotConfirmedError(
            "live calls need LLM_MODE set to live in the environment"
        )
    if environ.get("CONFIRM_LIVE") != LIVE_CONFIRMATION:
        raise LiveModeNotConfirmedError(
            "live mode spends real money: set CONFIRM_LIVE to "
            f"{LIVE_CONFIRMATION} to confirm"
        )
    endpoint = environ.get("AZURE_OPENAI_ENDPOINT", "")
    auth = environ.get("AZURE_OPENAI_AUTH", "")
    if auth == "managed-identity":
        if not endpoint:
            raise LiveModeNotConfirmedError(
                "live mode needs AZURE_OPENAI_ENDPOINT"
            )
        return LiveLlmClient(
            endpoint,
            "",
            settings,
            ledger_factory(),
            token_provider=ManagedIdentityToken().get_token,
        )
    if auth:
        raise LiveModeNotConfirmedError(
            "AZURE_OPENAI_AUTH must be empty or managed-identity"
        )
    api_key = environ.get("AZURE_OPENAI_API_KEY", "")
    if not endpoint or not api_key:
        raise LiveModeNotConfirmedError(
            "live mode needs AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_API_KEY"
        )
    return LiveLlmClient(endpoint, api_key, settings, ledger_factory())
