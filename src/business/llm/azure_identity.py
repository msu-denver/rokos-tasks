"""
File: azure_identity.py
Description: Fetch and cache an Azure OpenAI managed-identity access token.
Author(s): Tyler Black
"""

import json
import logging
import math
import re
import time
import urllib.request
from threading import Lock
from typing import Any

from src.business.llm.errors import LlmUnavailableError

IMDS_URL = (
    "http://169.254.169.254/metadata/identity/oauth2/token"
    "?api-version=2018-02-01&resource=https://cognitiveservices.azure.com"
)
REFRESH_SECONDS = 300
_BEARER_TOKEN = re.compile(r"[A-Za-z0-9._~+/=-]+")
logger = logging.getLogger(__name__)


class NoRedirects(urllib.request.HTTPRedirectHandler):
    """Refuse redirects on requests for or carrying credentials."""

    def redirect_request(self, *_: Any) -> None:
        """Return None so urllib raises the redirect as an HTTPError."""
        return None


_OPEN_IMDS = urllib.request.build_opener(
    urllib.request.ProxyHandler({}), NoRedirects()
).open


class ManagedIdentityToken:
    """Use IMDS to get a bearer token for Azure Cognitive Services."""

    def __init__(self) -> None:
        """Start without a cached token."""
        self._token = ""
        self._expires_on = 0.0
        self._lock = Lock()

    def get_token(self) -> str:
        """Return the cached token or refresh it within five minutes."""
        with self._lock:
            if self._expires_on - time.time() <= REFRESH_SECONDS:
                self._token, self._expires_on = self._fetch()
            return self._token

    @staticmethod
    def _fetch() -> tuple[str, float]:
        """Fetch a usable token without exposing IMDS response details."""
        request = urllib.request.Request(
            IMDS_URL, headers={"Metadata": "true"}, method="GET"
        )
        try:
            with _OPEN_IMDS(request, timeout=5) as response:
                payload = json.loads(response.read())
            token = payload["access_token"]
            expires_on = float(payload["expires_on"])
            if (
                isinstance(token, str)
                and _BEARER_TOKEN.fullmatch(token)
                and math.isfinite(expires_on)
                and expires_on > time.time()
            ):
                return token, expires_on
        except (
            OSError,
            ValueError,
            TypeError,
            KeyError,
            OverflowError,
        ) as exc:
            # The class and HTTP status say what failed; the body could
            # hold a token, so it's never logged.
            status = getattr(exc, "code", None)
            logger.warning(
                "managed identity token failed: %s%s",
                type(exc).__name__,
                f" (HTTP {status})" if isinstance(status, int) else "",
            )
        else:
            logger.warning("managed identity token failed: unusable reply")
        raise LlmUnavailableError("Azure managed identity token unavailable.")
