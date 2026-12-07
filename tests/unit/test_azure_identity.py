"""
File: test_azure_identity.py
Description: Verify managed-identity fetch, caching, and safe failure.
Author(s): Tyler Black
"""

import io
import json
import traceback
from unittest.mock import Mock
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request

import pytest

from src.business.llm import azure_identity
from src.business.llm.azure_identity import ManagedIdentityToken
from src.business.llm.client import LlmUnavailableError

TOKEN = "dummy.credential"


def _response(token: str, expires: str) -> io.BytesIO:
    return io.BytesIO(
        json.dumps({"access_token": token, "expires_on": expires}).encode()
    )


def test_token_fetch_cache_and_refresh(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Use the metadata GET request and refresh at the 300-second boundary."""
    clock = Mock(return_value=1000)
    opener = Mock(
        side_effect=[_response(TOKEN, "2000"), _response("new.token", "3000")]
    )
    monkeypatch.setattr(azure_identity.time, "time", clock)
    monkeypatch.setattr(azure_identity, "_OPEN_IMDS", opener)
    provider = ManagedIdentityToken()

    assert provider.get_token() == TOKEN
    request = opener.call_args.args[0]
    assert request.get_method() == "GET"
    assert request.get_header("Metadata") == "true"
    assert request.full_url == (
        "http://169.254.169.254/metadata/identity/oauth2/token"
        "?api-version=2018-02-01&resource=https://cognitiveservices.azure.com"
    )
    assert opener.call_args.kwargs == {"timeout": 5}
    clock.return_value = 1699
    assert provider.get_token() == TOKEN
    assert opener.call_count == 1
    clock.return_value = 1700
    assert provider.get_token() == "new.token"
    assert opener.call_count == 2


@pytest.mark.parametrize(
    "payload",
    [
        b'{"access_token":"dummy.credential"}',
        b'{"access_token":"dummy.credential","expires_on":"nan"}',
        b'{"access_token":"dummy.credential","expires_on":"1"}',
        b'{"access_token":"","expires_on":"3000"}',
        b'{"access_token":9,"expires_on":"3000"}',
        b"malformed dummy.credential",
    ],
)
def test_bad_token_payload_is_redacted(
    monkeypatch: pytest.MonkeyPatch, payload: bytes
) -> None:
    """Report malformed token responses without including the response."""
    monkeypatch.setattr(azure_identity.time, "time", lambda: 1000)
    monkeypatch.setattr(
        azure_identity, "_OPEN_IMDS", Mock(return_value=io.BytesIO(payload))
    )
    with pytest.raises(LlmUnavailableError, match="token unavailable") as exc:
        ManagedIdentityToken().get_token()
    assert TOKEN not in "".join(traceback.format_exception(exc.value))


def test_imds_network_error_is_redacted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Keep a transport failure and any credential out of the traceback."""
    opener = Mock(side_effect=OSError(TOKEN))
    monkeypatch.setattr(azure_identity, "_OPEN_IMDS", opener)
    with pytest.raises(LlmUnavailableError, match="token unavailable") as exc:
        ManagedIdentityToken().get_token()
    assert TOKEN not in "".join(traceback.format_exception(exc.value))


@pytest.fixture
def identity_log(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> pytest.LogCaptureFixture:
    """Capture the module's warnings.

    Alembic's fileConfig (run by the migration tests) disables loggers
    that already exist, this one included, so turn it back on.
    """
    monkeypatch.setattr(azure_identity.logger, "disabled", False)
    caplog.set_level("WARNING", logger=azure_identity.logger.name)
    return caplog


def test_imds_http_error_logs_its_status_but_not_its_body(
    monkeypatch: pytest.MonkeyPatch, identity_log: pytest.LogCaptureFixture
) -> None:
    """Log the error class and status so the refill log can explain it."""
    body = io.BytesIO(f'{{"error": "{TOKEN}"}}'.encode())
    error = HTTPError(azure_identity.IMDS_URL, 400, TOKEN, {}, body)
    monkeypatch.setattr(azure_identity, "_OPEN_IMDS", Mock(side_effect=error))
    with pytest.raises(LlmUnavailableError):
        ManagedIdentityToken().get_token()
    assert "HTTPError (HTTP 400)" in identity_log.text
    assert TOKEN not in identity_log.text


def test_imds_failures_log_only_the_error_class(
    monkeypatch: pytest.MonkeyPatch, identity_log: pytest.LogCaptureFixture
) -> None:
    """A transport failure logs its class; an unusable reply says so."""
    monkeypatch.setattr(
        azure_identity, "_OPEN_IMDS", Mock(side_effect=TimeoutError(TOKEN))
    )
    with pytest.raises(LlmUnavailableError):
        ManagedIdentityToken().get_token()
    monkeypatch.setattr(azure_identity.time, "time", lambda: 1000)
    monkeypatch.setattr(
        azure_identity,
        "_OPEN_IMDS",
        Mock(return_value=_response(TOKEN, "1")),
    )
    with pytest.raises(LlmUnavailableError):
        ManagedIdentityToken().get_token()
    assert "failed: TimeoutError\n" in identity_log.text + "\n"
    assert "failed: unusable reply" in identity_log.text
    assert TOKEN not in identity_log.text


def test_imds_never_uses_redirects_or_proxies() -> None:
    """Keep metadata requests local by default."""
    handlers = azure_identity._OPEN_IMDS.__self__.handlers
    redirect = next(h for h in handlers if isinstance(h, HTTPRedirectHandler))
    assert not any(isinstance(h, ProxyHandler) for h in handlers)
    assert redirect.redirect_request(Request(azure_identity.IMDS_URL)) is None
